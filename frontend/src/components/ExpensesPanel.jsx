import { useCallback, useEffect, useState } from "react";
import {
  apiErrorMessage,
  deleteRecord,
  fetchCategories,
  fetchRecords,
  updateRecord,
} from "../services/records";

const PAGE_SIZE = 50;

const todayLocal = () => new Date().toLocaleDateString("en-CA"); // YYYY-MM-DD

const inputClass =
  "w-full rounded-lg border border-slate-300 bg-slate-200 px-3 py-2 text-sm text-slate-900 focus:border-slate-900 focus:outline-none focus:ring-2 focus:ring-slate-400";

function EditForm({ record, categories, saving, error, onSave, onCancel }) {
  const [form, setForm] = useState({
    raw_label: record.raw_label,
    amount: record.amount,
    spent_at: record.spent_at,
    semantic_concept: record.semantic_concept,
  });
  const set = (key) => (e) => setForm((prev) => ({ ...prev, [key]: e.target.value }));

  const handleSubmit = (e) => {
    e.preventDefault();
    // Send only what changed.
    const changes = {};
    Object.keys(form).forEach((key) => {
      if (String(form[key]) !== String(record[key])) changes[key] = form[key];
    });
    onSave(changes);
  };

  return (
    <form onSubmit={handleSubmit} className="space-y-3">
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <label className="text-xs text-slate-300">
          Item
          <input value={form.raw_label} onChange={set("raw_label")} maxLength={255} className={inputClass} required />
        </label>
        <label className="text-xs text-slate-300">
          Amount
          <input type="number" min="0.01" step="0.01" value={form.amount} onChange={set("amount")} className={inputClass} required />
        </label>
        <label className="text-xs text-slate-300">
          Date
          <input type="date" max={todayLocal()} value={form.spent_at} onChange={set("spent_at")} className={inputClass} required />
        </label>
        <label className="text-xs text-slate-300">
          Category
          <select value={form.semantic_concept} onChange={set("semantic_concept")} className={inputClass}>
            {!categories.some((c) => c.semantic_id === form.semantic_concept) && (
              <option value={form.semantic_concept}>{form.semantic_concept}</option>
            )}
            {categories.map((c) => (
              <option key={c.semantic_id} value={c.semantic_id}>
                {c.semantic_id}
              </option>
            ))}
          </select>
        </label>
      </div>
      {error && <p className="text-sm text-red-200">{error}</p>}
      <div className="flex gap-2">
        <button type="submit" disabled={saving} className="rounded-lg bg-slate-200 px-4 py-2 text-sm font-semibold text-slate-900 hover:bg-slate-100 disabled:opacity-60">
          {saving ? "Saving..." : "Save"}
        </button>
        <button type="button" onClick={onCancel} disabled={saving} className="rounded-lg border border-slate-400 px-4 py-2 text-sm text-slate-100 hover:bg-slate-500">
          Cancel
        </button>
      </div>
    </form>
  );
}

export default function ExpensesPanel({ isOpen, onClose, currency, onBalanceChange, onNote }) {
  const [records, setRecords] = useState([]);
  const [count, setCount] = useState(0);
  const [categories, setCategories] = useState([]);
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState("");
  const [editingId, setEditingId] = useState(null);
  const [confirmingId, setConfirmingId] = useState(null);
  const [busy, setBusy] = useState(false);
  const [rowError, setRowError] = useState("");

  const load = useCallback(async (offset = 0) => {
    setLoading(true);
    setLoadError("");
    try {
      const data = await fetchRecords(PAGE_SIZE, offset);
      setRecords((prev) => (offset === 0 ? data.results : [...prev, ...data.results]));
      setCount(data.count);
      onBalanceChange?.(data.remaining_balance, data.currency);
    } catch {
      setLoadError("Could not load expenses.");
    } finally {
      setLoading(false);
    }
  }, [onBalanceChange]);

  useEffect(() => {
    if (!isOpen) return;
    setEditingId(null);
    setConfirmingId(null);
    setRowError("");
    load(0);
    fetchCategories().then(setCategories).catch(() => setCategories([]));
  }, [isOpen, load]);

  useEffect(() => {
    if (!isOpen) return undefined;
    const onKey = (e) => e.key === "Escape" && !busy && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [isOpen, busy, onClose]);

  if (!isOpen) return null;

  const handleSave = async (record, changes) => {
    if (Object.keys(changes).length === 0) {
      setEditingId(null);
      return;
    }
    setBusy(true);
    setRowError("");
    try {
      const data = await updateRecord(record.id, changes);
      setRecords((prev) => prev.map((r) => (r.id === record.id ? data.record : r)));
      onBalanceChange?.(data.remaining_balance, data.currency);
      if (data.note) onNote?.(data.note);
      setEditingId(null);
    } catch (error) {
      setRowError(apiErrorMessage(error, "Could not save changes."));
    } finally {
      setBusy(false);
    }
  };

  const handleDelete = async (record) => {
    setBusy(true);
    setRowError("");
    try {
      const data = await deleteRecord(record.id);
      setRecords((prev) => prev.filter((r) => r.id !== record.id));
      setCount((prev) => Math.max(0, prev - 1));
      onBalanceChange?.(data.remaining_balance, data.currency);
      if (data.note) onNote?.(data.note);
      setConfirmingId(null);
    } catch (error) {
      setRowError(apiErrorMessage(error, "Could not delete the expense."));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 px-4 py-6"
      onClick={() => !busy && onClose()}
      role="dialog"
      aria-modal="true"
      aria-label="Your expenses"
    >
      <div
        className="flex max-h-full w-full max-w-2xl flex-col rounded-3xl border border-slate-500 bg-slate-700 p-4 shadow-xl sm:p-6"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="mb-4 flex items-center justify-between">
          <h2 className="text-lg font-semibold text-slate-100">Your expenses</h2>
          <button type="button" onClick={onClose} disabled={busy} className="rounded-lg border border-slate-400 px-3 py-1 text-sm text-slate-100 hover:bg-slate-500">
            Close
          </button>
        </div>

        <div className="flex-1 space-y-3 overflow-y-auto rounded-2xl border border-slate-500 bg-slate-600 p-3">
          {loadError && <p className="text-sm text-red-200">{loadError}</p>}
          {!loading && !loadError && records.length === 0 && (
            <p className="text-sm text-slate-300">No expenses yet. Log one in the chat.</p>
          )}

          {records.map((record) => (
            <div key={record.id} className="rounded-xl bg-slate-500 p-3 text-slate-100">
              {editingId === record.id ? (
                <EditForm
                  record={record}
                  categories={categories}
                  saving={busy}
                  error={rowError}
                  onSave={(changes) => handleSave(record, changes)}
                  onCancel={() => { setEditingId(null); setRowError(""); }}
                />
              ) : (
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="min-w-0">
                    <p className="truncate font-medium">{record.raw_label}</p>
                    <p className="text-xs text-slate-300">
                      {record.spent_at} · {record.semantic_concept}
                    </p>
                  </div>
                  <div className="flex items-center gap-3">
                    <span className="font-semibold">
                      {currency} {record.amount}
                    </span>
                    {confirmingId === record.id ? (
                      <span className="flex items-center gap-2 text-sm">
                        Delete?
                        <button type="button" disabled={busy} onClick={() => handleDelete(record)} className="rounded-lg bg-red-200 px-3 py-1 font-semibold text-red-900 hover:bg-red-100 disabled:opacity-60">
                          Yes
                        </button>
                        <button type="button" disabled={busy} onClick={() => { setConfirmingId(null); setRowError(""); }} className="rounded-lg border border-slate-300 px-3 py-1 hover:bg-slate-400">
                          No
                        </button>
                      </span>
                    ) : (
                      <span className="flex gap-2">
                        <button type="button" onClick={() => { setEditingId(record.id); setConfirmingId(null); setRowError(""); }} className="rounded-lg border border-slate-300 px-3 py-1 text-sm hover:bg-slate-400">
                          Edit
                        </button>
                        <button type="button" onClick={() => { setConfirmingId(record.id); setEditingId(null); setRowError(""); }} className="rounded-lg border border-slate-300 px-3 py-1 text-sm hover:bg-slate-400">
                          Delete
                        </button>
                      </span>
                    )}
                  </div>
                  {confirmingId === record.id && rowError && (
                    <p className="w-full text-sm text-red-200">{rowError}</p>
                  )}
                </div>
              )}
            </div>
          ))}

          {loading && <p className="text-sm text-slate-300">Loading...</p>}
          {!loading && records.length < count && (
            <button type="button" onClick={() => load(records.length)} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-100 hover:bg-slate-500">
              Load more ({count - records.length} left)
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
