import { useEffect, useState } from "react";

// Every call goes to the gateway (same origin), which routes by path:
//   /api/links -> links, /api/stats -> analytics, /r -> redirect
async function api(path, options) {
  const res = await fetch(path, options);
  const servedBy = res.headers.get("X-Served-By");
  if (!res.ok) {
    let detail = res.statusText;
    try { detail = (await res.json()).detail ?? detail; } catch { /* not JSON */ }
    throw new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
  }
  const body = res.status === 204 ? null : await res.json();
  return { body, servedBy };
}

const shortUrl = (code) => `${window.location.origin}/r/${code}`;
const fmt = (iso) => (iso ? new Date(iso).toLocaleDateString() : "never");

function CreateForm({ onCreated }) {
  const [url, setUrl] = useState("");
  const [code, setCode] = useState("");
  const [days, setDays] = useState("");
  const [error, setError] = useState("");

  async function submit(e) {
    e.preventDefault();
    setError("");
    const payload = { target_url: url };
    if (code.trim()) payload.custom_code = code.trim();
    if (days !== "") payload.expires_in_days = Number(days);
    try {
      await api("/api/links", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      setUrl(""); setCode(""); setDays("");
      onCreated();
    } catch (err) {
      setError(err.message);
    }
  }

  return (
    <form className="create" onSubmit={submit}>
      <input className="url" placeholder="https://example.com/a/very/long/address"
             value={url} onChange={(e) => setUrl(e.target.value)} required />
      <input placeholder="custom code (optional)" value={code} onChange={(e) => setCode(e.target.value)} />
      <input type="number" min="0" placeholder="expires in days" value={days}
             onChange={(e) => setDays(e.target.value)} />
      <button>Shorten</button>
      {error && <p className="error">{error}</p>}
    </form>
  );
}

function Stats({ code, onClose }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let alive = true;
    const load = () => api(`/api/stats/${code}`)
      .then(({ body }) => alive && (setData(body), setError("")))
      .catch((err) => alive && setError(err.message));
    load();
    const t = setInterval(load, 3000);
    return () => { alive = false; clearInterval(t); };
  }, [code]);

  if (error) return <section className="panel"><p className="error">Analytics unavailable: {error}</p></section>;
  if (!data) return <section className="panel">Loading…</section>;
  const max = Math.max(1, ...data.daily.map((d) => d.clicks));
  return (
    <section className="panel">
      <div className="panel-head">
        <h2>/r/{code} · {data.total} clicks</h2>
        <button className="link" onClick={onClose}>close</button>
      </div>
      <div className="bars">
        {data.daily.map((d) => (
          <div key={d.day} className="bar" title={`${d.day}: ${d.clicks}`}>
            <div style={{ height: `${(d.clicks / max) * 100}%` }} />
            <span>{d.day.slice(8)}</span>
          </div>
        ))}
      </div>
      <div className="two">
        <div>
          <h3>Referrers</h3>
          {data.referrers.length === 0 && <p className="muted">none yet</p>}
          {data.referrers.map((r) => <p key={r.referrer}>{r.referrer}: {r.clicks}</p>)}
        </div>
        <div>
          <h3>Redirects served by</h3>
          {data.served_by.length === 0 && <p className="muted">none yet</p>}
          {data.served_by.map((r) => <p key={r.served_by}><code>{r.served_by}</code>: {r.clicks}</p>)}
        </div>
      </div>
    </section>
  );
}

function System() {
  const [rows, setRows] = useState([]);
  useEffect(() => {
    const probes = [
      ["links", "/api/links/_info"],
      ["redirect", "/r/_info"],
      ["analytics", "/api/stats/_info"],
    ];
    const load = async () => {
      const results = await Promise.all(probes.map(async ([name, path]) => {
        try {
          const { body, servedBy } = await api(path);
          return { name, ok: true, body, servedBy };
        } catch (err) {
          return { name, ok: false, error: err.message };
        }
      }));
      setRows(results);
    };
    load();
    const t = setInterval(load, 5000);
    return () => clearInterval(t);
  }, []);

  const detail = (r) => {
    const b = r.body;
    if (r.name === "links") return `database ${b.database} · ${b.links ?? "?"} links · code length ${b.code_length}`;
    if (r.name === "redirect") return `redis ${b.redis} · links service ${b.links_service} · cache ${b.cache_ttl_seconds}s`;
    return `database ${b.database} · redis ${b.redis} · workers ${b.workers ?? "?"} · backlog ${b.backlog ?? "?"}`;
  };

  return (
    <section className="panel system">
      <h2>Under the hood</h2>
      <table>
        <tbody>
          {rows.map((r) => (
            <tr key={r.name}>
              <td><span className={r.ok ? "dot ok" : "dot down"} />{r.name}</td>
              <td><code>{r.ok ? r.body.host : "unreachable"}</code></td>
              <td className="muted">{r.ok ? detail(r) : r.error}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="muted small">Refreshes every 5 seconds. The host column shows which replica answered.</p>
    </section>
  );
}

export default function App() {
  const [links, setLinks] = useState([]);
  const [clicks, setClicks] = useState({});
  const [error, setError] = useState("");
  const [selected, setSelected] = useState(null);

  async function load() {
    try {
      const { body } = await api("/api/links");
      setLinks(body);
      setError("");
      if (body.length) {
        try {
          const codes = body.map((l) => l.code).join(",");
          setClicks((await api(`/api/stats/summary?codes=${codes}`)).body);
        } catch {
          setClicks({});            // analytics down: the list still works
        }
      }
    } catch (err) {
      setError(`Links service unavailable: ${err.message}`);
    }
  }

  useEffect(() => {
    load();
    const t = setInterval(load, 5000);
    return () => clearInterval(t);
  }, []);

  async function remove(code) {
    await api(`/api/links/${code}`, { method: "DELETE" }).catch((err) => setError(err.message));
    if (selected === code) setSelected(null);
    load();
  }

  return (
    <main>
      <header>
        <h1>Snip</h1>
        <p className="muted">A link shortener built from small services.</p>
      </header>
      <CreateForm onCreated={load} />
      {error && <p className="error">{error}</p>}
      <table className="links">
        <thead>
          <tr><th>Short link</th><th>Target</th><th>Clicks</th><th>Expires</th><th /></tr>
        </thead>
        <tbody>
          {links.map((l) => (
            <tr key={l.code}>
              <td><a href={shortUrl(l.code)} target="_blank" rel="noreferrer">/r/{l.code}</a></td>
              <td className="target" title={l.target_url}>{l.target_url}</td>
              <td>{clicks[l.code] ?? "–"}</td>
              <td>{fmt(l.expires_at)}</td>
              <td className="actions">
                <button className="link" onClick={() => navigator.clipboard?.writeText(shortUrl(l.code))}>copy</button>
                <button className="link" onClick={() => setSelected(l.code)}>stats</button>
                <button className="link danger" onClick={() => remove(l.code)}>delete</button>
              </td>
            </tr>
          ))}
          {links.length === 0 && !error && (
            <tr><td colSpan="5" className="muted">No links yet. Shorten one above.</td></tr>
          )}
        </tbody>
      </table>
      {selected && <Stats code={selected} onClose={() => setSelected(null)} />}
      <System />
    </main>
  );
}
