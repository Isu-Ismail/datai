import React, { useState, useEffect } from 'react';
import { X, Check, AlertCircle } from 'lucide-react';

interface RowEditorModalProps {
  mode: 'add' | 'edit';
  tableName: string;
  columns: string[];
  requiredColumns: string[];
  initialValues?: Record<string, unknown>;
  saving?: boolean;
  onSave: (values: Record<string, unknown>) => Promise<void>;
  onClose: () => void;
}

export const RowEditorModal: React.FC<RowEditorModalProps> = ({
  mode,
  tableName,
  columns,
  requiredColumns,
  initialValues,
  saving = false,
  onSave,
  onClose,
}) => {
  const reqSet = new Set(requiredColumns);
  const [formValues, setFormValues] = useState<Record<string, string>>({});
  const [validationError, setValidationError] = useState<string | null>(null);

  useEffect(() => {
    const init: Record<string, string> = {};
    for (const col of columns) {
      const v = initialValues?.[col];
      init[col] = v === null || v === undefined ? '' : String(v);
    }
    setFormValues(init);
    setValidationError(null);
  }, [columns, initialValues]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const missing = columns.filter(
      (c) => reqSet.has(c) && (!formValues[c] || formValues[c].trim() === '')
    );
    if (missing.length > 0) {
      setValidationError(`Required field(s) missing: ${missing.join(', ')}`);
      return;
    }
    setValidationError(null);
    const payload: Record<string, unknown> = {};
    for (const col of columns) {
      const raw = formValues[col] ?? '';
      payload[col] = raw.trim() === '' ? null : raw;
    }
    await onSave(payload);
  };

  return (
    <div
      className="fixed inset-0 z-50 bg-slate-900/60 backdrop-blur-xs flex items-center justify-center p-4"
      onClick={onClose}
    >
      <div
        className="bg-white border border-slate-200 rounded-2xl shadow-2xl w-full max-w-xl overflow-hidden flex flex-col max-h-[85vh]"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="px-5 py-3.5 border-b border-slate-100 flex items-center justify-between">
          <div>
            <h2 className="text-sm font-bold text-slate-900">
              {mode === 'add' ? 'Add New Row' : 'Edit Row'} —{' '}
              <code className="font-mono text-blue-700">{tableName}</code>
            </h2>
            <p className="text-[11px] text-slate-500">
              Fields marked <span className="text-red-500 font-bold">*</span> are required by the table schema.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-100 cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="flex flex-col overflow-hidden">
          <div className="p-5 space-y-3 overflow-y-auto">
            {validationError && (
              <div className="rounded-lg bg-red-50 border border-red-200 px-3 py-2 text-xs text-red-700 flex items-center gap-2">
                <AlertCircle className="w-4 h-4 shrink-0" />
                <span>{validationError}</span>
              </div>
            )}

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              {columns.map((col) => {
                const isReq = reqSet.has(col);
                return (
                  <div key={col}>
                    <label className="block text-[11px] font-mono font-semibold text-slate-700 mb-1">
                      {col}
                      {isReq && <span className="text-red-500 ml-1 font-sans">*</span>}
                    </label>
                    <input
                      type="text"
                      value={formValues[col] ?? ''}
                      onChange={(e) =>
                        setFormValues((prev) => ({ ...prev, [col]: e.target.value }))
                      }
                      placeholder={isReq ? 'Required' : 'Optional (NULL)'}
                      className={`w-full rounded-lg border px-3 py-1.5 text-xs focus:outline-none ${
                        isReq && (!formValues[col] || formValues[col].trim() === '')
                          ? 'border-amber-300 bg-amber-50/30 focus:border-blue-500'
                          : 'border-slate-200 bg-white focus:border-blue-500'
                      }`}
                    />
                  </div>
                );
              })}
            </div>
          </div>

          <div className="px-5 py-3 border-t border-slate-100 bg-slate-50 flex items-center justify-end gap-2">
            <button
              type="button"
              onClick={onClose}
              className="px-3.5 py-1.5 rounded-lg border border-slate-200 bg-white text-xs font-semibold text-slate-600 hover:bg-slate-50 cursor-pointer"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={saving}
              className="inline-flex items-center gap-1.5 px-4 py-1.5 rounded-lg bg-blue-600 hover:bg-blue-700 disabled:opacity-50 text-white text-xs font-semibold cursor-pointer"
            >
              <Check className="w-3.5 h-3.5" />
              <span>{saving ? 'Saving...' : mode === 'add' ? 'Insert Row' : 'Save Changes'}</span>
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
